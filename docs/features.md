# Features

## Library Views and Sorting

Switch views from the header bar:

- **Cover Art Grid** - Adaptive grid of game covers. Adjust **Grid Card Size** (**Compact**, **Medium**, **Large**) and toggle **Show Cover Art** or **Show Badges** from the display options menu.
- **Compact List** - Scannable rows with thumbnails and inline **Play** or **Install...** buttons.
- **Details** - Sortable table with resizable columns: **Title**, **Genre**, **Rating**, **Playtime**, **Tags**, **Platform**, **Status**, **Version**, and **Location**. Click any column header to sort ascending or descending.

## Sidebar Filters, Tags, and Saved Views

The sidebar includes built-in views: **All Games**, **Recently Played**, **Installed**, **Linux Native**, **Windows**, and **Hidden**.

- **Tags:** Open any game page and add tags under **Tags** (for example, `Favorites`, `Backlog`, or `Cozy`). Existing tags from other games appear as quick-add chips.
- **Tag Filtering:** Open the display options menu in the header bar and check one or more tags under **Filter by Tags**.
- **Saved Views:** Click **Save Current View...** to pin your active filter, selected tags, search query, layout mode, and sort order under **Saved Views** in the sidebar.

## Store Info, DLCs, Bonus Content, and Achievements

When signed in to GOG, opening a game page loads:

- **About This Game** - Summary, release date, supported languages, GOG store link, and a scrollable **Screenshots** strip.
- **GOG Achievements** - Progress bar and collapsible list of unlocked and locked achievements with unlock dates and player rarity.
- **Serial Key** - Copyable CD key for games that provide one.
- **Download from GOG** - Offline installers with update notices when a newer version is available than your installed copy.
- **Owned DLCs** - One-click download for owned DLC installers.
- **Bonus Content & Extras** - One-click download for owned wallpapers, soundtracks, manuals, and artworks into `~/Games/GOG/Downloads/Extras/<Game>`.
- **Release Notes** - Collapsible official GOG **Version Changelog**.

## GOG Cloud Saves

Under **GOG Cloud Saves** on a game page:

1. For Windows games installed with Wine or Proton, Nebula resolves the save folder automatically when possible. For native Linux ports, click **Choose Folder...** once to point Nebula to the game's save directory.
2. Click **Sync Now**, **Download**, or **Upload**.
3. Before overwriting any local save file, Nebula writes a timestamped backup to `~/.local/share/nebula/cloud_backups/`.

## Personalization and Game Maintenance

- **My Rating:** Rate any game from 1 to 5 stars and sort by **My Rating**.
- **Notes:** Save personal reminders, builds, or launch notes on any game page.
- **Custom Cover Art:** Replace a game's cover with any local PNG, JPG, or WebP image, or reset it to the GOG default.
- **Hide from Library:** Move demos or unwanted entries out of **All Games** into **Hidden**.
- **Launch Parameters:** Set per-game **Extra Launch Arguments** and **Environment Variables** (such as `MANGOHUD=1`).
- **Verify & Repair:** Checks installed files, restores executable bits on `start.sh` and support scripts, flags incomplete `.split*` parts, and repairs missing or mismatched files when the original `.sh` installer is present.
- **Playtime:** Automatically records session length and last-played time when you launch a game.
- **Backup & Restore:** Open **Preferences** -> **Backup & Restore** to export or restore a portable `.zip` backup of your tags, saved views, ratings, notes, custom covers, playtime, cloud-save folders, companion settings, and preferences (GOG login tokens are excluded for safety).
