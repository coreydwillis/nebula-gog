#!/bin/sh
# Builds a self-contained Flatpak bundle for Bazzite, SteamOS, and other Flatpak desktops:
#   out/Nebula_<version>_Linux.flatpak
# Modeled on DCotE-Launcher's Flatpak pipeline (uses org.gnome.Platform directly).
set -eu
cd "$(dirname "$0")/.."

id=io.github.coreydwillis.Nebula
runtime=50
version=$(python3 -c "import nebula_app; print(nebula_app.VERSION)")

work=out/flatpak
app=$work/app
files=$app/files
rm -rf "$work"
mkdir -p "$files" "$app/var"

printf '[Application]\nname=%s\nruntime=org.gnome.Platform/x86_64/%s\nsdk=org.gnome.Sdk/x86_64/%s\n' \
    "$id" "$runtime" "$runtime" > "$app/metadata"

lib=$files/share/nebula
mkdir -p "$lib" "$files/bin" "$files/share/applications" "$files/share/metainfo" \
    "$files/share/icons/hicolor/scalable/apps" \
    "$files/share/icons/hicolor/256x256/apps" \
    "$files/share/licenses/$id"

cp -R nebula_app nebula "$lib/"
chmod +x "$lib/nebula"
ln -s ../share/nebula/nebula "$files/bin/nebula"
cp LICENSE CREDITS.md "$files/share/licenses/$id/"
cp "packaging/$id.desktop" "$files/share/applications/"
cp "packaging/$id.metainfo.xml" "$files/share/metainfo/"
cp "packaging/$id.svg" "$files/share/icons/hicolor/scalable/apps/"
cp "packaging/nebula-256.png" "$files/share/icons/hicolor/256x256/apps/$id.png"
if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$files/share/applications/$id.desktop"
fi
if command -v appstreamcli >/dev/null 2>&1; then
    appstreamcli validate --no-net --explain "$files/share/metainfo/$id.metainfo.xml"
    # Build AppStream catalog + cached PNG icons inside the bundle so Bazaar and GNOME Software
    # render Nebula's icon, description, and release notes for offline .flatpak installs.
    appstreamcli compose \
        --origin=flatpak \
        --components="$id" \
        --prefix=/ \
        --result-root="$files" \
        --data-dir="$files/share/app-info/xmls" \
        --icons-dir="$files/share/app-info/icons/flatpak" \
        "$files" || true
fi
if [ ! -f "$files/share/app-info/xmls/$id.xml.gz" ]; then
    mkdir -p "$files/share/app-info/xmls" \
        "$files/share/app-info/icons/flatpak/256x256" \
        "$files/share/app-info/icons/flatpak/128x128"
    cp "packaging/nebula-256.png" "$files/share/app-info/icons/flatpak/256x256/$id.png"
    cp "packaging/nebula-256.png" "$files/share/app-info/icons/flatpak/128x128/$id.png"
    python3 - "$files/share/metainfo/$id.metainfo.xml" "$files/share/app-info/xmls/$id.xml.gz" "$id" <<'PY'
import gzip, sys
src, dst, app_id = sys.argv[1:4]
text = open(src, encoding="utf-8").read().strip()
if text.startswith("<?xml"):
    text = text.split("?>", 1)[1].lstrip()
icons = (
    f'  <icon type="cached" width="256" height="256">{app_id}.png</icon>\n'
    f'  <icon type="stock">{app_id}</icon>\n'
)
if "<icon " not in text and "<launchable" in text:
    text = text.replace("<launchable", icons + "  <launchable", 1)
catalog = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<components version="0.16" origin="flatpak">\n'
    f'{text}\n'
    '</components>\n'
)
with gzip.open(dst, "wb") as fh:
    fh.write(catalog.encode("utf-8"))
PY
fi

# Least-privilege permissions:
#   Wayland-native (--socket=wayland --socket=fallback-x11) with GPU accel (--device=dri),
#   never legacy X11-only or unrestricted host device access.
#   ~/Games:create         install games, Nebula downloads, bonus extras, and staging
#   xdg-download:ro        read-only so users can open GOG .sh/.exe files from Downloads
#   org.freedesktop.Flatpak needed strictly so Nebula (as a general GOG library manager) can
#                          launch arbitrary user-installed Linux games, GE-Proton/Wine, and
#                          companion Flatpaks; self-updates degrade to XDG Portal if revoked.
flatpak build-finish "$app" --command=nebula \
    --socket=wayland --socket=fallback-x11 --share=ipc --socket=pulseaudio \
    --device=dri --share=network \
    --talk-name=org.freedesktop.Flatpak \
    --filesystem=~/Games:create --filesystem=xdg-download:ro \
    --filesystem=~/.local/share/Steam/compatibilitytools.d:ro \
    --filesystem=~/.steam/root/compatibilitytools.d:ro \
    --filesystem=~/.local/share/Steam/userdata:rw \
    --filesystem=~/.config/lgogdownloader:ro

flatpak build-export "$work/repo" "$app" stable
flatpak build-bundle "$work/repo" "out/Nebula_${version}_Linux.flatpak" "$id" stable \
    --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo
rm -rf "$work"
ls -lh out/*.flatpak
