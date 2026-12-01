"""Capture the native Windows frame with seven synthetic Spaces and twelve Favorites.

Run from the repository root with Pillow 11.2.1+ installed:
    python -m tests.arc_visual_smoke BROWSER_EXE NEW_OUTPUT_DIRECTORY
"""
import argparse
import ctypes
from ctypes import wintypes
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from PIL import Image, ImageDraw, ImageGrab

from tools.arc_transfer import prepare_profile


def make_profile(root, port):
    source = root / "arc"
    cache = source / "SidebarItemsFaviconCache"
    cache.mkdir(parents=True)
    favorites = [f"favorite-{i + 1}" for i in range(12)]
    pins = ["Portal", "Dashboard"]
    items = ["grid", {"childrenIds": favorites}, "pins", {"childrenIds": pins}]
    for i, key in enumerate(favorites + pins):
        url = f"http://127.0.0.1:{port}/site/{i + 1}"
        items.extend([key, {"title": key, "data": {"tab": {"savedURL": url}}}])
        icon = Image.new("RGB", (32, 32), ((55 + 37 * i) % 256, (115 + 59 * i) % 256, 147))
        ImageDraw.Draw(icon).text((7, 7), str(i + 1), fill="white")
        icon.save(cache / hashlib.md5(key.encode(), usedforsecurity=False).hexdigest(), format="PNG")
    spaces = []
    for i, symbol in enumerate(["🌍", "💼", "🎓", "💵", "💸", "⌛", "🎥"]):
        style = {"iconType": {"emoji_v2": symbol}, "windowTheme": {"primaryColorPalette": {
            "midTone": {"red": 52 / 255, "green": 105 / 255, "blue": 60 / 255}}}}
        spaces.extend([f"s{i + 1}", {"title": f"Space {i + 1}", "customInfo": style,
                                      "containerIDs": ["pinned", "pins"] if i == 2 else []}])
    sidebar = {"sidebar": {"containers": [{"spaces": spaces, "items": items,
                                           "topAppsContainerIDs": [None, "grid"]}]}}
    (source / "StorableSidebar.json").write_text(json.dumps(sidebar), encoding="utf-8")
    window = {"id": "test-window", "focusedSpaceID": "s3", "sidebarMode": "anchored", "sidebarWidth": 222,
              "contents": {"splitViewState": {"focusedContentID": "pane", "windowContentIDs": ["pane"]},
                           "windowContentSidebarItemMap": {"keysToValues": ["pane", "favorite-8"]}}}
    (source / "StorableWindows.json").write_text(json.dumps({"windows": [window]}), encoding="utf-8")
    profile = root / "browsr"
    prepare_profile(source, profile, None)
    return profile


def windows(pid):
    user32 = ctypes.windll.user32
    found = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback
    def visit(hwnd, unused):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            found.append((hwnd, title.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


class FixturePage(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        page = ("<!doctype html><title>Browsr visual fixture " + self.path + "</title>"
                "<style>body{background:#101a2a;color:white;font:16px system-ui;margin:40px}</style>"
                "<main>Workspace preview</main>")
        self.wfile.write(page.encode())

    def log_message(self, *args):
        pass


def capture(executable, output):
    output.mkdir()
    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    with ThreadingHTTPServer(("127.0.0.1", 0), FixturePage) as server, tempfile.TemporaryDirectory() as temp:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        profile = make_profile(Path(temp), server.server_port)
        proc = subprocess.Popen([executable, "--user-data-dir=" + str(profile), "--browsr-import-workspace", "--browsr-import-launcher",
                                 "--no-first-run", "--no-default-browser-check", "--start-maximized", "about:blank"])
        try:
            until = time.monotonic() + 60
            while time.monotonic() < until and proc.poll() is None:
                match = next(((hwnd, title) for hwnd, title in windows(proc.pid)
                              if title.startswith("Browsr visual fixture /site/8")), None)
                if match:
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("The browser did not select the eighth Favorite in the imported window")
            hwnd, title = match
            image = ImageGrab.grab(window=hwnd)
            image.save(output / "window.png")
            dpi = user32.GetDpiForWindow(hwnd)
            crop_width = round(240 * dpi / 96)
            image.crop((0, 0, crop_width, image.height)).save(output / "sidebar.png")
            (output / "capture.json").write_text(json.dumps({"title": title, "dpi": dpi,
                "pixels": list(image.size), "space": 3, "favorite": 8}, indent=2), encoding="utf-8")
        finally:
            for hwnd, title in windows(proc.pid):
                user32.PostMessageW(hwnd, 0x0010, 0, 0)
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    capture(args.executable.resolve(strict=True), args.output)
