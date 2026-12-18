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
    "$files/share/icons/hicolor/scalable/apps" "$files/share/licenses/$id"

cp -R nebula_app nebula "$lib/"
chmod +x "$lib/nebula"
ln -s ../share/nebula/nebula "$files/bin/nebula"
cp LICENSE CREDITS.md "$files/share/licenses/$id/"
cp "packaging/$id.desktop" "$files/share/applications/"
cp "packaging/$id.metainfo.xml" "$files/share/metainfo/"
cp "packaging/$id.svg" "$files/share/icons/hicolor/scalable/apps/"
if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$files/share/applications/$id.desktop"
fi
if command -v appstreamcli >/dev/null 2>&1; then
    appstreamcli validate --no-net --explain "$files/share/metainfo/$id.metainfo.xml"
fi

# Least-privilege permissions:
#   ~/Games:create         install games, Nebula downloads, bonus extras, and staging
#   xdg-download:ro        read-only so users can open GOG .sh/.exe files from Downloads
#   org.freedesktop.Flatpak needed to launch installed games/Proton and companion Flatpaks on host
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
