# SPDX-License-Identifier: GPL-3.0-only
"""Save a painted native frame from the disposable edge fixture."""
import argparse
import ctypes
import json
import time
from ctypes import wintypes
from pathlib import Path

from tests.arc_visual_smoke import print_window, visible_window, windows


def outline(image):
    # The test document is plain white with no scrollbars. Start in its
    # interior so light glyphs or title-bar icons cannot masquerade as edges.
    w, h = image.size
    white = (255, 255, 255)
    def edge(points):
        for distance, pos in enumerate(points):
            if image.getpixel(pos) != white:
                return distance
        raise ValueError("Could not distinguish the document from its frame")
    cx, cy = w // 2, h // 2
    left = cx - edge((x, cy) for x in range(cx, -1, -1)) + 1
    right = cx + edge((x, cy) for x in range(cx, w))
    top = cy - edge((cx, y) for y in range(cy, -1, -1)) + 1
    bottom = cy + edge((cx, y) for y in range(cy, h))
    corners = {}
    for name, y in (("top", top), ("bottom", bottom - 1)):
        if y < 0 or y >= h:
            continue
        corners[name] = [next((dx for dx in range(min(40, right - left))
                               if image.getpixel((x + direction * dx, y)) == white), None)
                         for x, direction in ((left, 1), (right - 1, -1))]
    return {"image_px": [w, h], "viewport_edges_px": [left, top, right, bottom],
            "corner_insets_px": corners}


def capture(pid, hwnd, destination):
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    if destination.exists():
        raise FileExistsError(destination)
    until = time.monotonic() + 10
    while time.monotonic() < until:
        owned = any(h == hwnd and title.startswith('Browsr edge QA ')
                    for h, title in windows(pid))
        if not owned or user32.GetForegroundWindow() != hwnd:
            raise RuntimeError('The synthetic edge window lost focus')
        image = print_window(hwnd)
        w, h = image.size
        if image.getpixel((w // 2, h // 2)) != (255, 255, 255):
            image = visible_window(hwnd)
        if image:
            w, h = image.size
            samples = image.crop((w // 2, h // 4, w * 3 // 4, h * 3 // 4)).resize((16, 16))
            header = image.crop((0, 0, w // 3, min(90, h))).resize((120, 32))
            if samples.getextrema() == ((255, 255),) * 3 and len(header.getcolors(3840)) > 12:
                measurement = outline(image)
                measurement["dpi"] = user32.GetDpiForWindow(wintypes.HWND(hwnd))
                image.save(destination)
                destination.with_suffix('.json').write_text(json.dumps(measurement, indent=2), encoding='utf-8')
                if destination.stem == 'folded':
                    # In the six-DIP hover rail, the shelf Add glyph used to
                    # remain visible after the sidebar had finished folding.
                    left, top, _, bottom = measurement["viewport_edges_px"]
                    scale = measurement["dpi"] / 96
                    for x in range(left - round(5 * scale), left):
                        rail = image.getpixel((x, (top + bottom) // 2))
                        for y in range(bottom - round(48 * scale), bottom - round(8 * scale)):
                            pixel = image.getpixel((x, y))
                            if min(a - b for a, b in zip(pixel, rail)) > 65:
                                raise AssertionError(f"Folded sidebar artwork remains at {(x, y)}")
                print(f'{destination.name} captured at {w} x {h}, {user32.GetDpiForWindow(wintypes.HWND(hwnd))} DPI')
                return
        time.sleep(.2)
    raise RuntimeError('The fixture page and native frame were not both painted')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pid', type=int)
    parser.add_argument('hwnd', type=int)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    capture(args.pid, args.hwnd, args.destination)
