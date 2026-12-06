"""Check whole-window toolbar captures against the owner's 150%-scale Arc references."""
import argparse
import json
from pathlib import Path

from PIL import Image


def check(directory):
    for content in ("empty", "page", "https"):
        states = json.loads((directory / f"{content}-maximized-states.json").read_text())
        for state, m in states.items():
            scale = m["dpi"] / 96
            with Image.open(directory / f"{content}-maximized-{state}.png") as frame:
                def glyph_x(label):
                    left, top, width, height = m["controls_px"][label]
                    cx, cy = round(left + width / 2), round(top + height / 2)
                    radius = round(10 * scale)
                    xs = []
                    for y in range(cy - radius, cy + radius + 1):
                        before = frame.getpixel((cx - radius, y))[:3]
                        after = frame.getpixel((cx + radius, y))[:3]
                        for x in range(cx - radius + 1, cx + radius):
                            rgb = frame.getpixel((x, y))[:3]
                            contrast = sum(abs(c - (a + b)/2) for c, a, b in zip(rgb, before, after))
                            if contrast > 24:
                                xs.append(x)
                    if not xs:
                        raise AssertionError(f"{content} {state} missing {label} glyph")
                    return (min(xs) + max(xs)) / 2
                back, forward, reload = map(glyph_x, ("Back", "Forward", "Reload"))
                split, minimize = map(glyph_x, ("Open tab in split view", "Minimize"))
            measured = [forward - back, reload - forward, minimize - split]
            expected = [36 * scale, 36 * scale, 60.5 * scale / 1.5]
            print(f"{content} {state}: navigation and caption distances {measured} px", flush=True)
            assert all(abs(a-b) <= 1.5 for a,b in zip(measured, expected)), (measured, expected)
            toggle = "Expand tabs" if state == "folded" else "Collapse tabs"
            assert f"{toggle} (Ctrl+S)" in m["controls_px"], m["controls_px"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    check(parser.parse_args().directory)
