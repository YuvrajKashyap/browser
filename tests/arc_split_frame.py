"""Verify both synthetic split panes are painted in the same native window."""
import ctypes
from pathlib import Path
import sys
import time

from tests.arc_visual_smoke import print_window, visible_window, windows


def capture(pid, output):
    ctypes.windll.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        for handle, title in windows(pid):
            if not title.startswith(("left", "first-fallback")) or not title.endswith(" - Browsr"):
                continue
            frame = visible_window(handle) or print_window(handle)
            counts = dict((color, n) for n, color in frame.getcolors(frame.width * frame.height))
            first, second = counts.get((181, 121, 75), 0), counts.get((48, 120, 136), 0)
            if min(first, second) < 5000:
                continue
            if not ctypes.windll.user32.IsZoomed(ctypes.c_void_p(handle)):
                raise AssertionError("The Arc window was maximized but its restored split is in a normal window")
            proportion = first / (first + second)
            frame.save(output / "split-window.png")
            if not .55 <= proportion <= .65:
                raise AssertionError(f"Restored 3:2 split painted at {proportion:.1%}")
            print(f"PASS both panes painted in one native window, first pane {proportion:.1%}. {output}")
            return
        time.sleep(.4)
    raise AssertionError("Could not find both painted split pages in one Browsr window")


if __name__ == "__main__":
    capture(int(sys.argv[1]), Path(sys.argv[2]))
