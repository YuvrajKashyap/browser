"""Generate the optional local menu glyph from a transparent square PNG."""
import argparse
from pathlib import Path

from PIL import Image


def prepare(image_path, chromium_source):
    dest = chromium_source / "chrome/browser/ui/views/tabs/vertical/browsr_local_menu_glyph.inc"
    if not (dest.parent / "top_container_button.cc").is_file():
        raise ValueError("Select the patched Chromium source directory")
    with Image.open(image_path) as image:
        if image.mode != "RGBA" or image.width != image.height or not 8 <= image.width <= 64:
            raise ValueError("Use an 8–64 pixel square RGBA PNG with a transparent background")
        alpha = image.getchannel("A")
        size = image.width
    levels = alpha.point(lambda a: round(a * 15 / 255))
    if levels.getextrema()[0] != 0 or levels.getextrema()[1] == 0:
        raise ValueError("The glyph must have both visible and transparent pixels")
    output = [f"gfx::CANVAS_DIMENSIONS, {size},"]
    for level in range(1, 16):
        rectangles = []
        for y in range(size):
            x = 0
            while x < size:
                if levels.getpixel((x, y)) != level:
                    x += 1
                    continue
                start = x
                while x < size and levels.getpixel((x, y)) == level:
                    x += 1
                rectangles.append(f"gfx::ROUND_RECT, {start}, {y}, {x-start}, 1, 0,")
        if rectangles:
            output.append(f"gfx::NEW_PATH, gfx::PATH_COLOR_ALPHA, {level * 17},")
            output.extend(rectangles)
    temp = dest.with_suffix(".tmp")
    temp.write_text("\n".join(output) + "\n", encoding="ascii")
    temp.replace(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    parser.add_argument("chromium_source", type=Path)
    args = parser.parse_args()
    prepare(args.png, args.chromium_source)
