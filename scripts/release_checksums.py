"""Write a SHA-256 manifest for every file in a release staging directory."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys


def write_checksums(directory: Path) -> Path:
    manifest = directory / "SHA256SUMS"
    lines = []
    for asset in sorted(directory.iterdir()):
        if asset == manifest or not asset.is_file():
            continue
        if any(c in asset.name for c in "\r\n\\"):
            raise ValueError("Unsupported release asset filename")
        with asset.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {asset.name}\n")
    if not lines:
        raise ValueError("No release assets to checksum")
    manifest.write_text("".join(lines), encoding="utf-8", newline="\n")
    return manifest


if __name__ == "__main__":
    write_checksums(Path(sys.argv[1]))
