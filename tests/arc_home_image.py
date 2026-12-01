"""Generate and measure a two-color wallpaper for the offline new-tab fixture."""
import argparse
from pathlib import Path

from PIL import Image


COLORS = ((167, 31, 201), (23, 199, 87))


def create(path):
    image = Image.new("RGB", (160, 90), COLORS[0])
    image.paste(COLORS[1], (80, 0, 160, 90))
    image.save(path, quality=98)


def coverage(path):
    with Image.open(path) as source:
        image = source.convert("RGB").resize((80, 50))
    counts = [0, 0]
    for x in range(image.width):
        for y in range(image.height):
            pixel = image.getpixel((x, y))
            for index, color in enumerate(COLORS):
                if max(abs(a - b) for a, b in zip(pixel, color)) < 12:
                    counts[index] += 1
    return min(counts) / (image.width * image.height)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "coverage"))
    parser.add_argument("image", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        create(args.image)
    else:
        print(coverage(args.image))
