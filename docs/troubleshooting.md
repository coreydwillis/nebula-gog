# Troubleshooting

## Signing In to GOG

- **Redirect URL rejected:** Make sure you copy the entire address from your browser's address bar after signing in on GOG. It should start with `https://embed.gog.com/on_login_success` and include `code=...`.
- **Session expired:** Open the main menu and click **Sign Out**, then **Sign In to GOG...** again.

## Linux `.sh` Installers

- **Installer is not executable:** You do not need to run `chmod +x`. Open or drop the `.sh` file directly into Nebula.
- **Large games (such as Psychonauts 2) need extra disk space:** Games using GOG's `support/split_files` temporarily hold both the split parts and the reassembled file before deleting the parts. Keep about 1.5x the game's uncompressed size free during installation.

## Windows Games on Linux

- **No Proton or Wine found:** Open **Preferences** and click **Download Latest GE-Proton** under **Windows Compatibility (Wine & Proton)**.

## GOG Cloud Saves

- **"GOG Cloud Saves are not enabled for this game":** Only games that support GOG Galaxy Cloud Saves on GOG's servers can sync.
- **Native Linux save folder not auto-detected:** Many older GOG games only list Windows save paths in GOG's cloud configuration. Click **Choose Folder...** on the **GOG Cloud Saves** card once to select your local Linux save directory.
- **Restoring a backup:** Before overwriting any local save file during download, Nebula saves a copy in `~/.local/share/nebula/cloud_backups/<game_key>/`.

## Flatpak Permissions on Bazzite / Bazaar

- Nebula requests read-only access to `~/Downloads` (so you can pick local installers) and read/write access to `~/Games` (where games and Nebula downloads live).
- Nebula uses `org.freedesktop.Flatpak` so it can launch installed games, Wine/Proton, and companion Flatpaks on the host outside the GNOME Platform sandbox.
