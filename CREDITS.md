# Credits & Acknowledgements

Nebula is an original Python + GTK4/libadwaita application that builds on ideas,
protocols, and conventions from the Linux gaming community:

- **[frebergguru/gog-manager](https://github.com/frebergguru/gog-manager)** (GPL-3.0-or-later)
  - Inspiration for turning GOG offline installers into a unified GTK4/libadwaita game library, Wine/Proton runner discovery locations, GE-Proton downloader workflow, desktop shortcut escaping, GOG Galaxy Cloud Saves protocol reference, and single-file AppImage packaging.
- **[Sude-/lgogdownloader](https://github.com/Sude-/lgogdownloader)** (WTFPL)
  - Reference for GOG Galaxy OAuth2 authentication parameters (`auth.gog.com/auth` and `auth.gog.com/token`), GOG account/library API endpoints (`embed.gog.com/account/getFilteredProducts` and `gameDetails`), and `galaxy_tokens.json` session compatibility.
- **[GloriousEggroll/proton-ge-custom](https://github.com/GloriousEggroll/proton-ge-custom)**
  - Source of downloadable GE-Proton releases for running Windows GOG games on Linux.
- **[imLinguin/comet](https://github.com/imLinguin/comet)**
  - Open-source GOG Galaxy Communication Service daemon enabling in-game Galaxy achievements, stats, leaderboards, and multiplayer.
- **[DCotE-Launcher](https://github.com/coreydwillis/DCotE-Launcher)**
  - UI architecture, responsive libadwaita widget helpers, and Bazzite/SteamOS Flatpak packaging pipeline.

GOG and GOG Galaxy are trademarks of GOG sp. z o.o. Nebula is an independent
community project and is not affiliated with GOG.
