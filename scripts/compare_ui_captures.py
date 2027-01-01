"""Build equal-scale, content-focused contact sheets from native detail captures."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw

CAPTURES = (
    ("Linux", "linux-detail-{theme}.png"),
    ("Windows", "nebula-detail-{theme}.png"),
    ("macOS", "macos-detail-{theme}.png"),
)
THEMES = ("light", "dark")
PANEL_WIDTH = 480
MAX_PANEL_HEIGHT = 440


def compare(root: Path, output: Path) -> None:
    panels = []
    for theme in THEMES:
        for platform, pattern in CAPTURES:
            name = pattern.format(theme=theme)
            matches = list(root.rglob(name))
            if len(matches) != 1:
                raise ValueError(f"Expected one capture for {name}, got {len(matches)}")
            with Image.open(matches[0]) as image:
                width, height = image.size
                if width < 800 or height < 500:
                    raise ValueError(f"Undersized capture {name}: {width}x{height}")
                panel = image.convert("RGB")
                if all(low == high for low, high in panel.getextrema()):
                    raise ValueError(f"Blank capture: {name}")
                # Scale by width for every platform. Cropping the bottom to the
                # common height preserves comparable text and control sizes.
                scaled_height = round(height * PANEL_WIDTH / width)
                panel = panel.resize((PANEL_WIDTH, scaled_height), Image.Resampling.LANCZOS)
                panels.append((platform, theme, (width, height), panel))

    panel_height = min(MAX_PANEL_HEIGHT, *(panel.height for _, _, _, panel in panels))
    cell_width, cell_height = PANEL_WIDTH + 20, panel_height + 42
    sheet = Image.new("RGB", (cell_width * len(CAPTURES), cell_height * len(THEMES)), "#303030")
    draw = ImageDraw.Draw(sheet)
    for index, (platform, theme, size, panel) in enumerate(panels):
        x, y = (index % len(CAPTURES)) * cell_width + 10, (index // len(CAPTURES)) * cell_height + 8
        draw.text((x, y), f"{platform} | {theme} | {size[0]}x{size[1]}", fill="white")
        sheet.paste(panel.crop((0, 0, PANEL_WIDTH, panel_height)), (x, y + 23))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("captures", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.captures, args.output)
