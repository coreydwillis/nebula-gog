# Contributing

Thank you for helping improve Nebula. This guide covers how to report a bug, suggest a feature, and submit a pull request.

## Choose the Right Repository

| Topic | Where to go |
|---|---|
| Nebula app, GOG sync, installer wizard, cloud saves, or UI | [Nebula issues](https://github.com/coreydwillis/nebula-gog/issues) |
| Psychonauts Launcher settings or Gamescope integration | [Psychonauts Launcher issues](https://github.com/coreydwillis/psychonauts-launcher/issues) |
| Dark Corners of the Earth Launcher | [DCotE Launcher issues](https://github.com/coreydwillis/DCotE-Launcher/issues) |

## Report a Bug

1. Check [Troubleshooting](docs/troubleshooting.md) for known issues and fixes.
2. Search the [open issues](https://github.com/coreydwillis/nebula-gog/issues). If yours is already open, add new details there.
3. Otherwise, open a new issue with your OS, Nebula version, steps to reproduce, and any error toast or terminal output.

## Suggest a Feature

Check the [Roadmap](docs/roadmap.md) and open issues first, then open a feature request describing the problem you want to solve.

## Submit a Pull Request

For a large change, open an issue first so we can agree on the approach before you start.

1. Fork the repository and create a branch from `main`.
2. Keep each pull request focused on one topic.
3. Run the unit tests before opening a pull request:

   ```bash
   python3 -m unittest discover -s tests -v
   ```

4. If you changed Linux packaging or metadata, verify the Flatpak build and AppStream validation:

   ```bash
   ./packaging/flatpak.sh
   ```

5. If you changed a page or setting, update `docs/` and check both light and dark themes.

## Project Rules

- **No game content** - Never commit copyrighted game files, art, audio, or extracted installers.
- **Compatible licenses** - Only include code you wrote or code under a GPL-3.0-compatible license. Credit references in [CREDITS.md](CREDITS.md).
- **Shared logic first** - Put GOG API, caching, cloud saves, tags, and installer logic in `nebula_app/core/` so Linux, macOS, and Windows stay in sync.
- **Least-privilege Flatpak permissions** - Avoid `--filesystem=home`, `--filesystem=host`, or unnecessary write permissions. Keep `appstreamcli validate` passing.
- **Safe file handling** - Back up local save files before overwriting them during cloud sync, and write JSON state files atomically.
- **Clear documentation** - Write short, plain sentences. Use bold for buttons and pages. Avoid em or en dashes.

## Related

- [Development](docs/development.md) - Repo structure, testing, and building for all three platforms.
- [Roadmap](docs/roadmap.md) - What works today and what is planned.
