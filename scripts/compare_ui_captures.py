"""Build a labeled contact sheet from native game detail captures."""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw


def compare(root: Path, output: Path) -> None:
    patterns = ("linux-detail-{theme}.png", "nebula-detail-{theme}.png", "macos-detail-{theme}.png")
    panels = []
    for theme in ("light", "dark"):
        for pattern in patterns:
            matches = list(root.rglob(pattern.format(theme=theme)))
            if len(matches) != 1:
                raise ValueError(f"Expected one capture for {pattern.format(theme=theme)}, got {len(matches)}")
            with Image.open(matches[0]) as image:
                panel = image.convert("RGB")
                panel.thumbnail((480, 500))
                panels.append((matches[0].stem, panel))
    width, height = 500, 540
    sheet = Image.new("RGB", (width * 3, height * 2), "#303030")
    draw = ImageDraw.Draw(sheet)
    for index, (label, panel) in enumerate(panels):
        x, y = (index % 3) * width + 10, (index // 3) * height + 10
        draw.text((x, y), label, fill="white")
        sheet.paste(panel, (x, y + 22))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("captures", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compare(args.captures, args.output)
