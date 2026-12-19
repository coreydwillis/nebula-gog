#!/bin/sh
# Builds a native Arch Linux .pkg.tar.zst package:
#   out/nebula-gog-<version>-1-any.pkg.tar.zst
# Runs makepkg natively on Arch, or inside the official archlinux:base-devel Docker image.
set -eu
cd "$(dirname "$0")/.."

version=$(python3 -c "import nebula_app; print(nebula_app.VERSION)")
mkdir -p out

build_native() {
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    sed -e "s/^pkgver=.*/pkgver=${version}/" \
        -e "s/^source=.*/source=()/" \
        -e "s/^sha256sums=.*/sha256sums=()/" \
        packaging/arch/PKGBUILD > "$work/PKGBUILD"
    src_dir="$PWD"
    (cd "$work" && NEBULA_LOCAL_SRC="$src_dir" makepkg -d -f --noconfirm)
    cp "$work"/nebula-gog-*.pkg.tar.zst out/
}

if command -v makepkg >/dev/null 2>&1; then
    build_native
elif command -v docker >/dev/null 2>&1; then
    docker run --rm \
        -e "PKGVER=${version}" \
        -v "$PWD:/src:ro" \
        -v "$PWD/out:/out" \
        archlinux:base-devel \
        bash -euo pipefail -c '
            useradd -m builder
            mkdir -p /build
            sed -e "s/^pkgver=.*/pkgver=${PKGVER}/" \
                -e "s/^source=.*/source=()/" \
                -e "s/^sha256sums=.*/sha256sums=()/" \
                /src/packaging/arch/PKGBUILD > /build/PKGBUILD
            chown -R builder:builder /build
            su - builder -c "cd /build && NEBULA_LOCAL_SRC=/src makepkg -d -f --noconfirm"
            pkg=(/build/nebula-gog-*.pkg.tar.zst)
            pacman -Qip "${pkg[0]}"
            pacman -Qlp "${pkg[0]}" | head -n 40
            cp "${pkg[0]}" /out/
        '
else
    echo "ERROR: Neither makepkg nor docker is available to build the Arch Linux package." >&2
    exit 1
fi

ls -lh out/nebula-gog-*.pkg.tar.zst
