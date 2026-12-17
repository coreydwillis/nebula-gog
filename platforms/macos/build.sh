#!/bin/sh
# Builds out/Nebula.app (with AppIcon.icns) and out/Nebula_<version>_macOS.dmg
# containing Nebula.app and a drag-to-Applications symlink.
set -eu
cd "$(dirname "$0")"

version=$(python3 -c "import json; print(json.load(open('../shared/product.json'))['version'])")
swift build -c release

app=out/Nebula.app
rm -rf out
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/core"

cp .build/release/Nebula "$app/Contents/MacOS/Nebula"
sed "s/@VERSION@/$version/g" Info.plist.in > "$app/Contents/Info.plist"
cp -R ../../nebula_app "$app/Contents/Resources/core/"
find "$app/Contents/Resources/core" -name '__pycache__' -type d -exec rm -rf {} +
cp -R ../shared "$app/Contents/Resources/shared"

# Generate AppIcon.icns from 1024x1024 AppIcon.png using macOS sips + iconutil
if [ -f AppIcon.png ]; then
    iconset=out/AppIcon.iconset
    mkdir -p "$iconset"
    sips -z 16 16     AppIcon.png --out "$iconset/icon_16x16.png"      > /dev/null
    sips -z 32 32     AppIcon.png --out "$iconset/icon_16x16@2x.png"   > /dev/null
    sips -z 32 32     AppIcon.png --out "$iconset/icon_32x32.png"      > /dev/null
    sips -z 64 64     AppIcon.png --out "$iconset/icon_32x32@2x.png"   > /dev/null
    sips -z 128 128   AppIcon.png --out "$iconset/icon_128x128.png"    > /dev/null
    sips -z 256 256   AppIcon.png --out "$iconset/icon_128x128@2x.png" > /dev/null
    sips -z 256 256   AppIcon.png --out "$iconset/icon_256x256.png"    > /dev/null
    sips -z 512 512   AppIcon.png --out "$iconset/icon_256x256@2x.png" > /dev/null
    sips -z 512 512   AppIcon.png --out "$iconset/icon_512x512.png"    > /dev/null
    cp AppIcon.png                      "$iconset/icon_512x512@2x.png"
    iconutil -c icns "$iconset" -o "$app/Contents/Resources/AppIcon.icns"
    rm -rf "$iconset"
fi

# Ad-hoc sign the app bundle
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"

# Stage DMG with Nebula.app and a drag-to-Applications symlink
stage=out/dmg
mkdir -p "$stage"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"

dmg="out/Nebula_${version}_macOS.dmg"
hdiutil create -volname "Nebula" -srcfolder "$stage" -ov -format UDZO "$dmg"
rm -rf "$stage"
ls -lh out/*.dmg
