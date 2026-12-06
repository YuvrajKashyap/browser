"""Save a whole native BrowserView frame for a synthetic Peek fixture."""
import argparse
import ctypes
from ctypes import wintypes
import json
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageGrab

from tests.arc_visual_smoke import print_window, windows


def capture(pid, output, screen=False):
    user32 = ctypes.windll.user32
    # UIA reports physical screen coordinates. Match that coordinate space so
    # GetWindowRect and the PrintWindow bitmap include the entire window at
    # non-100% scaling.
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    candidates = []
    for hwnd, title in windows(pid):
        rect = wintypes.RECT()
        if user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            candidates.append((max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top),
                               hwnd, title))
    if not candidates:
        raise RuntimeError(f"No visible native window found for synthetic browser PID {pid}")
    _, hwnd, title = max(candidates)
    bounds = wintypes.RECT()
    if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(bounds)):
        raise ctypes.WinError()
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT
    dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd))
    if screen:
        helper = Path(__file__).with_name("focus_fixture_window.ps1")
        subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                        f". '{helper}'; if (!([BrowsrFixtureFocus]::Select([IntPtr]{hwnd}, {pid}))) {{exit 1}}"],
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        time.sleep(1)
        image = ImageGrab.grab(bbox=(bounds.left, bounds.top, bounds.right, bounds.bottom),
                               all_screens=True).convert("RGB")
    else:
        image = print_window(hwnd)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    colors = image.resize((96, 54)).getcolors(96 * 54)
    (output.with_suffix(".json")).write_text(json.dumps({
        "title": title,
        "pixels": list(image.size),
        "windowBounds": [bounds.left, bounds.top, bounds.right, bounds.bottom],
        "dpi": dpi,
        "sampledColorCount": len(colors or []),
        "screenshot": str(output.resolve()),
    }, indent=2), encoding="utf-8")
    print(f"PASS saved {image.width}x{image.height} native window frame: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--screen", action="store_true")
    args = parser.parse_args()
    capture(args.pid, args.output, args.screen)
