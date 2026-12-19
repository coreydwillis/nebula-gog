#!/bin/sh
# Builds a native Debian/Ubuntu/Linux Mint .deb package:
#   out/Nebula_<version>_Linux_all.deb
set -eu
cd "$(dirname "$0")/.."

pkg=nebula-gog
id=io.github.coreydwillis.Nebula
version=$(python3 -c "import nebula_app; print(nebula_app.VERSION)")

work=out/deb
root=$work/${pkg}_${version}_all
rm -rf "$work"
mkdir -p \
    "$root/DEBIAN" \
    "$root/usr/bin" \
    "$root/usr/share/nebula" \
    "$root/usr/share/applications" \
    "$root/usr/share/metainfo" \
    "$root/usr/share/icons/hicolor/scalable/apps" \
    "$root/usr/share/icons/hicolor/256x256/apps" \
    "$root/usr/share/doc/$pkg"

cp -R nebula_app nebula "$root/usr/share/nebula/"
find "$root/usr/share/nebula" -type d -name "__pycache__" -exec rm -rf {} +
find "$root/usr/share/nebula" -type f -name "*.py[co]" -delete
chmod 0755 "$root/usr/share/nebula/nebula"
ln -s ../share/nebula/nebula "$root/usr/bin/nebula"

cp "packaging/$id.desktop" "$root/usr/share/applications/"
cp "packaging/$id.metainfo.xml" "$root/usr/share/metainfo/"
cp "packaging/$id.svg" "$root/usr/share/icons/hicolor/scalable/apps/"
cp "packaging/nebula-256.png" "$root/usr/share/icons/hicolor/256x256/apps/$id.png"
cp LICENSE "$root/usr/share/doc/$pkg/copyright"
cp CREDITS.md "$root/usr/share/doc/$pkg/"

installed_size=$(du -sk "$root/usr" | awk '{print $1}')

cat > "$root/DEBIAN/control" <<EOF
Package: $pkg
Version: $version
Section: games
Priority: optional
Architecture: all
Maintainer: Corey Willis <coreydwillis@users.noreply.github.com>
Homepage: https://github.com/coreydwillis/nebula-gog
Installed-Size: $installed_size
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1
Recommends: gir1.2-webkit-6.0 | gir1.2-webkit2-4.1, desktop-file-utils
Suggests: wine, lgogdownloader, flatpak
Description: GOG game library manager and installer wizard
 Nebula is a native GTK4/Libadwaita app for browsing, installing, and playing
 your GOG game library with cloud saves, achievements, friends, and one-click
 companion launchers.
EOF

cat > "$root/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 0755 "$root/DEBIAN/postinst"

cat > "$root/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 0755 "$root/DEBIAN/postrm"

mkdir -p out
out_deb="out/Nebula_${version}_Linux_all.deb"
dpkg-deb --build --root-owner-group "$root" "$out_deb"
rm -rf "$work"
dpkg-deb --info "$out_deb"
ls -lh "$out_deb"
