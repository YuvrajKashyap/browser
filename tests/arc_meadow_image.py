"""Measure the warm sun and sky in an actual headless window capture."""
import json
import statistics
import sys

from PIL import Image, ImageStat


def measure(filename):
    image = Image.open(filename).convert("RGB")
    width, height = image.size
    sky = image.crop((int(width * .05), int(height * .07),
                      int(width * .35), int(height * .25)))
    points = []
    for y in range(0, height // 2, 2):
        for x in range(width // 2, width, 2):
            red, green, blue = image.getpixel((x, y))
            if red > 235 and 140 < green < 222 and blue < 115:
                points.append((x, y))
    sun = None
    if len(points) >= 5:
        sun = [statistics.median(axis) for axis in zip(*points)]
    return {"sky": ImageStat.Stat(sky).mean, "sun": sun}


def relative_luminance(pixel):
    red, green, blue = [channel / 255 for channel in pixel]
    def linear(channel):
        return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
    return .2126 * linear(red) + .7152 * linear(green) + .0722 * linear(blue)


def label_contrast(filename, positions):
    image = Image.open(filename).convert("RGB")
    ratios = []
    for box in positions:
        # Exclude rounded corners. The darkest fifth measures the actual
        # composited panel, the brightest 2% measure painted glyph strokes.
        crop = image.crop((int(box["left"]) + 3, int(box["top"]) + 2,
                           int(box["right"]) - 3, int(box["bottom"]) - 2))
        light = sorted(relative_luminance(crop.getpixel((x, y)))
                       for y in range(crop.height) for x in range(crop.width))
        ratios.append(round((light[int(.98 * len(light))] + .05) /
                            (light[int(.20 * len(light))] + .05), 2))
    return ratios


if __name__ == "__main__":
    result = (label_contrast(sys.argv[1], json.loads(sys.argv[2]))
              if len(sys.argv) > 2 else measure(sys.argv[1]))
    print(json.dumps(result))
