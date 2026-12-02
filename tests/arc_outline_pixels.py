"""Check native white/gray page captures for the Arc-like interior edge."""
import argparse
from PIL import Image


def check(path, level, corner=False):
    image = Image.open(path).convert('RGB')
    x = image.width // 2
    target = (level, level, level)
    expected = round(level * 240 / 255)
    y = image.height // 2
    if corner:
        # Arc's private white/gray PNGs use the first straight-edge pixel as
        # the origin; these 150%-fixture offsets are outside its page clip.
        edge_color = round(level * 240 / 255)
        is_edge = lambda p: max(abs(c - edge_color) for c in p) <= 2
        left = next(p for p in range(image.width // 2) if is_edge(image.getpixel((p, y))))
        top = next(p for p in range(20, image.height // 2) if is_edge(image.getpixel((x, p))))
        for dx, dy in ((2, 1), (1, 2), (0, 3)):
            pixel = image.getpixel((left + dx, top + dy))
            assert max(abs(c - level) for c in pixel) > 2, ('top-left', 'page-color leak', (dx, dy), pixel)
    coords = {
        'top': [(x, p) for p in range(20, image.height // 2)],
        'bottom': [(x, p) for p in range(image.height - 1, image.height // 2, -1)],
        'left': [(p, y) for p in range(image.width // 2)],
        'right': [(p, y) for p in range(image.width - 1, image.width // 2, -1)],
    }
    for side, points in coords.items():
        index = next(i for i in range(2, len(points) - 2)
                     if all(image.getpixel(points[i + d]) == target for d in range(3)))
        edge = image.getpixel(points[index - 1])
        print(path, side, 'interior', target, 'edge', edge, 'at', points[index - 1], flush=True)
        assert all(abs(channel - expected) <= 2 for channel in edge), (side, edge, expected)
        assert image.getpixel(points[index - 2]) != target, (side, 'page-color leak before edge', points[index - 2])


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('white')
    p.add_argument('--gray')
    p.add_argument('--corner', action='store_true')
    a = p.parse_args()
    check(a.white, 255, a.corner)
    if a.gray:
        check(a.gray, 128, a.corner)
