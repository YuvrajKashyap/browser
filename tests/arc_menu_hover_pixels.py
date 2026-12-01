"""Measure the two labels Arc reveals on hover, using only a disposable native window."""
import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
import time

from PIL import ImageGrab, ImageStat
from tests.arc_visual_smoke import windows


def run(pid, handle, rect, destination):
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    hwnd = wintypes.HWND(handle)
    if not any(h == handle and title.startswith("Browsr menu QA") for h, title in windows(pid)):
        raise ValueError("Expected the disposable menu test window.")
    frame = wintypes.RECT()
    user.GetWindowRect(hwnd, ctypes.byref(frame))
    left, top, right, bottom = rect
    dpi = user.GetDpiForWindow(hwnd) / 96
    old = wintypes.POINT()
    user.GetCursorPos(ctypes.byref(old))

    def move(x, y):
        target = user.WindowFromPoint(wintypes.POINT(x, y))
        if user.GetForegroundWindow() != handle or user.GetAncestor(target, 2) != handle:
            raise RuntimeError("The disposable fixture is covered.")
        if not user.SetCursorPos(x, y):
            raise OSError("Could not move the pointer inside the fixture.")

    def capture():
        crop_top = top - round(24 * dpi)
        def owns_crop():
            return all(user.GetAncestor(user.WindowFromPoint(wintypes.POINT(x,y)), 2) == handle
                       for x in range(left+2, right-1, 18)
                       for y in range(crop_top+2, bottom-1, 12))
        if not owns_crop():
            raise RuntimeError("The disposable New Tab row is covered")
        image = ImageGrab.grab(bbox=(left, crop_top, right, bottom), all_screens=True)
        if not owns_crop():
            raise RuntimeError("Another window covered the New Tab row during capture")
        return image

    def text_contrast(image, y1, y2):
        area = image.crop((image.width - round(53 * dpi), y1,
                           image.width - round(6 * dpi), y2)).convert("L")
        # A flat rounded hover fill cannot satisfy the glyph contrast check.
        return ImageStat.Stat(area).stddev[0]

    try:
        move((frame.left + frame.right) // 2, (frame.top + frame.bottom) // 2)
        time.sleep(.3)
        idle = capture()
        move(left + round(26 * dpi), (top + bottom) // 2)
        deadline = time.monotonic() + 5
        split = round(24 * dpi)
        while True:
            hover = capture()
            row = (split + round(4 * dpi), hover.height - round(4 * dpi))
            clear = (max(0, split - round(16 * dpi)), split - round(4 * dpi))
            if all(text_contrast(hover, *area) >= text_contrast(idle, *area) + 2
                   for area in (row, clear)) or time.monotonic() >= deadline:
                break
            time.sleep(.1)
        point = wintypes.POINT()
        user.GetCursorPos(ctypes.byref(point))
        print(f"Native hover target {(left + round(26*dpi),(top+bottom)//2)}; actual cursor {(point.x,point.y)}; row {rect}; scale {dpi}", flush=True)
        if destination:
            idle.save(destination / "new-tab-idle.png")
            hover.save(destination / "new-tab-hover.png")
        for name, span in (("New Tab shortcut", row), ("Clear label", clear)):
            before, after = (text_contrast(image, *span) for image in (idle, hover))
            if after < before + 2:
                raise AssertionError(f"{name}: idle contrast {before:.2f}; hovered {after:.2f}")
        print("PASS both shortcut and Clear glyphs appeared on hovering New Tab.")
    finally:
        user.SetCursorPos(old.x, old.y)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pid", type=int)
    parser.add_argument("hwnd", type=int)
    parser.add_argument("bounds", type=int, nargs=4)
    parser.add_argument("--evidence", type=Path)
    flags = parser.parse_args()
    run(flags.pid, flags.hwnd, flags.bounds, flags.evidence)
