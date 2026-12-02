"""Capture isolated forced-high-contrast restored, maximized and F11 states."""
import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
import tempfile
import time

from tests.arc_visual_smoke import print_window, windows
from tests.timed_archive_smoke import launched, wait_for


def assert_new_tab_contrast(image, dpi):
    # This fresh empty-Space fixture has the enabled New Tab action at this
    # location; ignore its plus glyph and assess the word against white.
    scale = dpi / 96
    border = round(7 * scale)
    region = image.convert("RGB").crop(tuple(round(v * scale) + border
                                            for v in (40, 99, 110, 125)))
    pixels = list(region.getdata())
    background = max(pixels, key=lambda c: sum(c))
    def luminance(rgb):
        linear = [v/255/12.92 if v/255 <= .04045 else ((v/255+.055)/1.055)**2.4 for v in rgb]
        return .2126*linear[0] + .7152*linear[1] + .0722*linear[2]
    contrast = sorted(((luminance(background)+.05)/(luminance(p)+.05) for p in pixels), reverse=True)
    # Require several dark glyph pixels, not just a single antialiased speck.
    measured = contrast[9]
    print("New Tab strong-pixel contrast", round(measured, 2), "background", background, flush=True)
    assert measured >= 4.5, f"Enabled New Tab text contrast {measured:.2f}:1 below 4.5:1"


def run(executable, output):
    output.mkdir(parents=True, exist_ok=True)
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    with tempfile.TemporaryDirectory(prefix="browsr-high-contrast-") as tmp:
        with launched(executable, Path(tmp), extra_args=["--force-high-contrast", "--window-size=1200,800"]) as pages:
            wait_for(pages)
            hwnd = wait_for(lambda: next((h for h, _ in windows(pages.browser_pid)), None))
            def capture(name):
                time.sleep(1.5)
                rect = wintypes.RECT()
                assert user32.GetWindowRect(hwnd, ctypes.byref(rect))
                image = print_window(hwnd)
                image.save(output / (name + ".png"))
                print(name, "rect", (rect.left, rect.top, rect.right, rect.bottom),
                      "image", image.size, "foreground", user32.GetForegroundWindow() == hwnd, flush=True)
                return rect
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
            restored = capture("restored")
            user32.ShowWindow(hwnd, 3)
            maximized = capture("maximized")
            assert maximized.right-maximized.left > restored.right-restored.left
            assert_new_tab_contrast(print_window(hwnd), user32.GetDpiForWindow(hwnd))
            assert user32.GetForegroundWindow() == hwnd, "fixture lost foreground before F11"
            def f11():
                user32.keybd_event(0x7A, 0, 0, 0)
                user32.keybd_event(0x7A, 0, 2, 0)
            f11()
            fullscreen = capture("fullscreen")
            assert (fullscreen.left, fullscreen.top, fullscreen.right, fullscreen.bottom) != (maximized.left, maximized.top, maximized.right, maximized.bottom)
            f11()
            returned = capture("returned")
            assert (returned.left, returned.top, returned.right, returned.bottom) == (maximized.left, maximized.top, maximized.right, maximized.bottom)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.executable, args.output)
