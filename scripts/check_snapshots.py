"""Validate the native WPF capture set."""
import argparse
from pathlib import Path
import struct

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    for page in ("grid", "mosaic", "list", "details", "detail"):
        for theme in ("light", "dark"):
            path = folder / f"nebula-{page}-{theme}.png"
            data = path.read_bytes()
            if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
                raise SystemExit(f"Invalid PNG: {path}")
            width, height = struct.unpack(">II", data[16:24])
            if width < 800 or height < 500:
                raise SystemExit(f"Unexpected size {width}x{height}: {path}")
    print("Verified 10 native WPF captures")

if __name__ == "__main__":
    main()
