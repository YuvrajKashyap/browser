"""Measure sidebar geometry from a native Windows capture in client pixels."""
import argparse
from collections import Counter
import itertools
import json
from pathlib import Path

from PIL import Image


def runs(values):
    start = 0
    for value, group in itertools.groupby(values):
        end = start + sum(1 for _ in group)
        if value:
            yield start, end
        start = end


def measure(image, offset=(0, 0), scale=1.5):
    x0, y0 = offset
    image = image.convert("RGB").crop((x0, y0, image.width, image.height))
    # The exposed sidebar below the grid carries the Space tint. Limit the
    # analysis to the first three columns; the page can use the same tint.
    width = round(216 * scale)
    sample_height = min(image.height, round(265 * scale))
    band = image.crop((0, 0, width, sample_height))
    colors = Counter({color: count for count, color in band.getcolors(band.width * band.height)})
    background = Counter(band.getpixel((2, y)) for y in range(sample_height)).most_common(1)[0][0]
    colors.pop(background, None)
    tile = colors.most_common(1)[0][0]
    px = band.load()
    def is_tile(x, y):
        return all(abs(a - b) <= 1 for a, b in zip(px[x, y], tile))
    # Four nearly flat tile interiors; favicon pixels in the middle of a
    # tile should not break the detected row.
    threshold = round(80 * scale)
    rows = list(runs(sum(is_tile(x, y) for x in range(width)) >= threshold for y in range(sample_height)))
    rows = [(a, b) for a, b in rows if b-a > round(30 * scale)]
    if len(rows) != 4:
        raise ValueError(f"Expected four Favorite rows, found {rows!r}")
    top, bottom = rows[0]
    y = bottom - round(9 * scale)
    columns = [(a, b) for a, b in runs(is_tile(x, y) for x in range(width)) if b-a > round(40*scale)]
    if len(columns) != 3:
        raise ValueError(f"Expected three Favorite columns, found {columns!r}")
    # Measure actual glyph ink, since centered button bounds can still leave
    # the emoji row visibly higher than the Library and Add buttons.
    px_image = image.load()
    shelf = {}
    for name, inset_start, inset_end in (("library", 10, 34), ("first_space", 40, 55),
                                           ("third_space", 80, 99), ("add", 188, 205)):
        levels = [y for y in range(image.height-round(65*scale),
                                   image.height-offset[1]-round(12*scale))
                    for x in range(round(inset_start*scale), round(inset_end*scale))
                    if max(abs(a-b) for a,b in zip(px_image[x,y], background)) > 35]
        if levels:
            shelf[name] = (min(levels) + max(levels)) / 2
    return {"space_tint_rgb": list(background), "favorite_tile_rgb": list(tile),
            "shelf_ink_centers_y_px": shelf,
            "column_left_px": [a for a,b in columns], "tile_width_px": [b-a for a,b in columns],
            "row_top_px": [a for a,b in rows], "tile_height_px": [b-a for a,b in rows],
            "gaps_x_px": [r[0]-l[1] for l,r in zip(columns, columns[1:])],
            "gaps_y_px": [r[0]-l[1] for l,r in zip(rows, rows[1:])]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--offset", type=int, default=0, help="Left/top nonclient pixels included in the capture")
    parser.add_argument("--scale", type=float, default=1.5)
    args = parser.parse_args()
    with Image.open(args.capture) as image:
        print(json.dumps(measure(image, (args.offset, args.offset), args.scale), indent=2))
