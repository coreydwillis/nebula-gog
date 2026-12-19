#!/bin/sh
set -eu
files=${1:?installation prefix required}
id=io.github.coreydwillis.Nebula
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
