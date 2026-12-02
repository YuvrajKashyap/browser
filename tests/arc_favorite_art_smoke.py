# SPDX-License-Identifier: GPL-3.0-only
"""Measure the native Favorite glyph during home favicon changes and an off-site redirect."""
import argparse
import base64
import ctypes
from ctypes import wintypes
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
import subprocess
import shutil
from contextlib import contextmanager
import tempfile
import threading
import time

from PIL import Image
from tests.arc_visual_smoke import print_window, visible_window, windows
from tests.timed_archive_smoke import launched, wait_for


def run(exe, scratch, transparent=False):
    colors = {"captured": (245, 25, 18), "static": (25, 70, 230),
              "badge": (255, 214, 16), "away": (188, 24, 227)}
    png = {}
    for name, color in colors.items():
        data = io.BytesIO()
        icon = Image.new("RGBA", (32, 32), (*color, 255))
        if transparent and name == "captured":
            for y in range(11, 21):
                for x in range(11, 21):
                    icon.putpixel((x, y), (0, 0, 0, 0))
        icon.save(data, format="PNG")
        png[name] = data.getvalue()
    state = {"step": "home"}
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in ("/stage", "/stage?"):
                data = state["step"].encode()
                mime = "text/plain"
            elif self.path.startswith("/icons/") and self.path[7:-4] in png:
                data = png[self.path[7:-4]]
                mime = "image/png"
            else:
                remote = self.server is away
                name = "away" if remote else "static"
                js = "" if remote else """
let changed=false;
setInterval(async()=>{const stage=await(await fetch('/stage',{cache:'no-store'})).text();
if(stage==='badge'&&!changed){changed=true; document.querySelector('link').href='/icons/badge.png';}
if(stage==='away')location.href=REDIRECT;
},250);""".replace("REDIRECT", json.dumps(f"http://127.0.0.2:{away.server_port}/signed-out"))
                data = (f"<title>Favorite glyph QA {name}</title><link rel='icon' href='/icons/{name}.png'>"
                        f"<body style='background:white'>Fixture<script>{js}</script>").encode()
                mime = "text/html"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except OSError:
                pass
        def log_message(self, *_):
            pass
    with tempfile.TemporaryDirectory(prefix="browsr-icon-profile-", dir=scratch) as tmp, \
            ThreadingHTTPServer(("127.0.0.1", 0), Site) as home, \
            ThreadingHTTPServer(("127.0.0.2", 0), Site) as away:
        for server in (home, away):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            root = Path(tmp)
            (root / "Default").mkdir()
            def target_for(address):
                port = int((root / "DevToolsActivePort").read_text().splitlines()[0])
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=2) as response:
                    matches = [target["id"] for target in json.load(response)
                               if target["type"] == "page" and target["url"] == address]
                if len(matches) == 1:
                    return matches[0]
                return None
            url = f"http://127.0.0.1:{home.server_port}/home"
            space = "01234567012345670123456701234567"
            fixture = {"version": 1, "active": space, "selected": "favorite",
                       "spaces": [{"id": space,"name": "Colors","color": -1,"icon": ""}],
                       "tabs": [{"kind": "favorite","space": space,"home": url,"url": url,
                                 "source": "favorite","title":"Favorite",
                                 "favicon":{"png":base64.b64encode(png["captured"]).decode(),
                                            "width":32,"height":32}}]}
            (root/"Browsr import.json").write_text(json.dumps(fixture))
            @contextmanager
            def browser(**kwargs):
                try:
                    with launched(exe, root, **kwargs) as pages:
                        yield pages
                finally:
                    # Preserve synthetic crash diagnostics before temporary profile cleanup.
                    for dump in (root / "Crashpad" / "reports").glob("*.dmp"):
                        shutil.copy2(dump, scratch / ("pin-qa-" + dump.name))
            flags = ["--force-device-scale-factor=1", "--force-renderer-accessibility", "--window-size=1000,700"]
            user32 = ctypes.windll.user32
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            for first in (True, False):
                with browser(importing=first, extra_args=flags) as pages:
                    wait_for(lambda: any("/home" in page or "/signed-out" in page for page in pages()))
                    # Resolve only a window belonging to this disposable profile.
                    def browser_window():
                        for handle, _ in windows(pages.browser_pid):
                            class_name = ctypes.create_unicode_buffer(128)
                            user32.GetClassNameW(handle, class_name, len(class_name))
                            if class_name.value == "Chrome_WidgetWin_1":
                                return handle
                    hwnd = wait_for(browser_window)
                    user32.ShowWindow(hwnd, 4)  # A restored tab can still have its saved title.
                    def expect(label, name, inspect_mask=False):
                        def measured():
                            frame = print_window(hwnd)
                            if len(frame.resize((40,30)).getcolors(1200)) < 4:
                                frame = visible_window(hwnd)
                            if frame is None: return False
                            tile = frame.crop((0, 24, min(290,frame.width), min(160,frame.height)))
                            count = sum(1 for p in tile.getdata() if max(abs(x-y) for x,y in zip(p,colors[name]))<=10)
                            if count < 40: return False
                            tile.save(scratch / f"icon-{label}.png")
                            if inspect_mask:
                                points = [(x, y) for y in range(tile.height) for x in range(tile.width)
                                          if max(abs(a-b) for a,b in zip(tile.getpixel((x,y)), colors[name])) <= 10]
                                left, right = min(x for x,y in points), max(x for x,y in points)
                                top, bottom = min(y for x,y in points), max(y for x,y in points)
                                # The native loading animation can paint a smaller icon first.
                                if right-left < 12 or bottom-top < 12:
                                    return False
                                # An unmasked opaque square fills its bounding-box corner.
                                for x,y in ((left,top), (right,top), (left,bottom), (right,bottom)):
                                    assert max(abs(a-b) for a,b in zip(tile.getpixel((x,y)), colors[name])) > 10, (label, x, y)
                                cx, cy = (left+right)//2, (top+bottom)//2
                                center = tile.getpixel((cx,cy))
                                if transparent:
                                    background = tile.getpixel((left-3, cy))
                                    assert max(abs(a-b) for a,b in zip(center, background)) <= 10, (center, background)
                                else:
                                    assert max(abs(a-b) for a,b in zip(center, colors[name])) <= 10, center
                                print(label, 'icon bounds', (left, top, right, bottom), 'center', center, flush=True)
                            return count
                        print(label, name, wait_for(measured, 25), "native pixels", flush=True)
                    if first:
                        expect("transparent" if transparent else "import", "captured", inspect_mask=True)
                        if transparent:
                            print("PASS transparent favicon interior remains transparent", flush=True)
                            return
                        time.sleep(2)
                        state["step"] = "badge"
                        expect("live-badge", "badge")
                        state["step"] = "away"
                        wait_for(lambda: any("/signed-out" in x for x in pages()))
                        expect("redirect", "captured")
                        # Arc uses a single icon click for a Space pin, a double
                        # click anywhere on a Favorite, and ordinary single-click
                        # selection must preserve the current page.
                        state["step"] = "home"
                        frame = print_window(hwnd)
                        area = frame.crop((0, 24, min(290, frame.width), min(160, frame.height)))
                        red = [(x, y + 24) for y in range(area.height) for x in range(area.width)
                               if all(abs(a - b) <= 10 for a, b in zip(area.getpixel((x,y)), colors["captured"]))]
                        assert red
                        outline = wintypes.RECT()
                        user32.GetWindowRect(hwnd, ctypes.byref(outline))
                        x = outline.left + sum(i for i, _ in red) // len(red)
                        y = outline.top + sum(i for _, i in red) // len(red)
                        # This fixture fixes device scale at 1; a tile extends beyond its 18px favicon.
                        old_point = wintypes.POINT()
                        user32.GetCursorPos(ctypes.byref(old_point))
                        current = user32.GetForegroundWindow()
                        thread = ctypes.windll.kernel32.GetCurrentThreadId()
                        other = user32.GetWindowThreadProcessId(current, None)
                        attached = bool(other and thread != other and user32.AttachThreadInput(thread, other, True))
                        try:
                            user32.BringWindowToTop(hwnd)
                            user32.SetForegroundWindow(hwnd)
                        finally:
                            if attached:
                                user32.AttachThreadInput(thread, other, False)
                        def click(where):
                            if (user32.GetForegroundWindow() != hwnd or
                                user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(where, y)), 2) != hwnd):
                                raise AssertionError("The disposable Favorite tile is covered.")
                            user32.SetCursorPos(where, y)
                            user32.mouse_event(2, 0, 0, 0, 0)
                            user32.mouse_event(4, 0, 0, 0, 0)
                        try:
                            target = wait_for(lambda: target_for(f"http://127.0.0.2:{away.server_port}/signed-out"))
                            click(x)
                            time.sleep(user32.GetDoubleClickTime() / 1000 + .2)
                            assert any("/signed-out" in value for value in pages()), "Single click reset Favorite"
                            click(x + 17)
                            time.sleep(.055)
                            click(x + 17)
                            wait_for(lambda: url in pages())
                            assert wait_for(lambda: target_for(url)) == target, pages()
                            print("PASS single click retains Favorite location; double click on the tile returns the same tab home.", flush=True)
                        finally:
                            user32.SetCursorPos(old_point.x, old_point.y)

                    else:
                        expect("migrated-restart", "captured")
                        new_home = url.replace("/home", "/edited-home")
                        subprocess.run(["powershell", "-NoProfile", "-File",
                            str(Path(__file__).with_name("arc_edit_pin.ps1")),
                            "-FixturePid", str(pages.browser_pid), "-Original", url,
                            "-NewHome", new_home], check=True)
                        assert url in pages(), "Editing the home navigated the live tab."
                if first:
                    prefs = root/"Default/Preferences"
                    previous = json.loads(prefs.read_bytes())
                    assert previous["browsr"]["favorites"]["home_icons"].pop("favorite")["home"] == url
                    del previous["browsr"]["favorites"]["home_icons"]
                    prefs.write_text(json.dumps(previous))
                else:
                    saved = json.loads((root/"Default/Preferences").read_bytes())
                    records = saved["browsr"]["pins"]["catalog"]["records"]
                    assert [entry["home"] for entry in records.values()] == [new_home]
                    assert next(iter(records.values()))["favorite"]
                    print("PASS edited Favorite address persisted without navigating; pin identity and type survived.", flush=True)
            with browser(extra_args=flags) as pages:
                target = wait_for(lambda: target_for(url))
                subprocess.run(["powershell", "-NoProfile", "-File",
                    str(Path(__file__).with_name("arc_edit_pin.ps1")),
                    "-FixturePid", str(pages.browser_pid), "-Original", new_home,
                    "-NewHome", new_home, "-VerifySaved"], check=True)
                wait_for(lambda: new_home in pages())
                assert wait_for(lambda: target_for(new_home)) == target, pages()
                print("PASS restart preserved edited home and double-click navigated the original Favorite to it.")
            print("PASS original artwork, live favicon badge, other-host redirect and legacy profile upgrade")
        finally:
            home.shutdown()
            away.shutdown()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("executable", type=Path)
    p.add_argument("--scratch", type=Path, required=True)
    args = p.parse_args()
    run(args.executable, args.scratch)
    run(args.executable, args.scratch, transparent=True)
