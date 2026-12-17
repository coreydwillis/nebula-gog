#!/bin/sh
# Builds out/Nebula.app and out/Nebula_<version>_macOS.dmg on macOS.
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
cp -R ../shared "$app/Contents/Resources/shared"

hdiutil create -volname "Nebula" -srcfolder "$app" -ov -format UDZO "out/Nebula_${version}_macOS.dmg"
ls -lh out/*.dmg
