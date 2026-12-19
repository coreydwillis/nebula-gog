#!/bin/sh
# Builds a single-file AppImage: out/Nebula-<version>-x86_64.AppImage
# Requires appimagetool on PATH.
set -eu
cd "$(dirname "$0")/.."

id=io.github.coreydwillis.Nebula
version=$(python3 -c "import nebula_app; print(nebula_app.VERSION)")
arch=$(uname -m)

appdir=out/AppDir
rm -rf "$appdir"
mkdir -p "$appdir/usr/bin" "$appdir/usr/share/nebula" \
    "$appdir/usr/share/applications" "$appdir/usr/share/metainfo" \
    "$appdir/usr/share/icons/hicolor/scalable/apps" \
    "$appdir/usr/share/icons/hicolor/256x256/apps"

cp -R nebula_app nebula "$appdir/usr/share/nebula/"
chmod +x "$appdir/usr/share/nebula/nebula"
ln -s ../share/nebula/nebula "$appdir/usr/bin/nebula"

cp "packaging/$id.desktop" "$appdir/usr/share/applications/"
cp "packaging/$id.desktop" "$appdir/$id.desktop"
cp "packaging/$id.metainfo.xml" "$appdir/usr/share/metainfo/$id.metainfo.xml"
cp "packaging/$id.metainfo.xml" "$appdir/usr/share/metainfo/$id.appdata.xml"
cp "packaging/$id.svg" "$appdir/usr/share/icons/hicolor/scalable/apps/"
if [ -f "packaging/nebula-256.png" ]; then
    cp "packaging/nebula-256.png" "$appdir/usr/share/icons/hicolor/256x256/apps/$id.png"
    cp "packaging/nebula-256.png" "$appdir/$id.png"
    cp "packaging/nebula-256.png" "$appdir/.DirIcon"
elif [ -f "platforms/macos/AppIcon.png" ]; then
    cp "platforms/macos/AppIcon.png" "$appdir/usr/share/icons/hicolor/256x256/apps/$id.png"
    cp "platforms/macos/AppIcon.png" "$appdir/$id.png"
    cp "platforms/macos/AppIcon.png" "$appdir/.DirIcon"
else
    cp "packaging/$id.svg" "$appdir/$id.svg"
fi

cat > "$appdir/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec python3 "$HERE/usr/share/nebula/nebula" "$@"
EOF
chmod +x "$appdir/AppRun"

mkdir -p out
ARCH="$arch" appimagetool "$appdir" "out/Nebula-${version}-${arch}.AppImage"
rm -rf "$appdir"
ls -lh out/*.AppImage
