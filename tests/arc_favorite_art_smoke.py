# SPDX-License-Identifier: GPL-3.0-only
"""Measure the native Favorite glyph during home favicon changes and an off-site redirect."""
import argparse
import base64
import ctypes
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import time

from PIL import Image
from tests.arc_visual_smoke import print_window, visible_window, windows
from tests.timed_archive_smoke import launched, wait_for


def run(exe, scratch):
    colors = {"captured": (245, 25, 18), "static": (25, 70, 230),
              "badge": (255, 214, 16), "away": (188, 24, 227)}
    png = {}
    for name, color in colors.items():
        data = io.BytesIO()
        Image.new("RGB", (32, 32), color).save(data, format="PNG")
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
            url = f"http://127.0.0.1:{home.server_port}/home"
            space = "01234567012345670123456701234567"
            fixture = {"version": 1, "active": space, "selected": "favorite",
                       "spaces": [{"id": space,"name": "Colors","color": -1,"icon": ""}],
                       "tabs": [{"kind": "favorite","space": space,"home": url,"url": url,
                                 "source": "favorite","title":"Favorite",
                                 "favicon":{"png":base64.b64encode(png["captured"]).decode(),
                                            "width":32,"height":32}}]}
            (root/"Browsr import.json").write_text(json.dumps(fixture))
            flags = ["--force-device-scale-factor=1", "--window-size=1000,700"]
            user32 = ctypes.windll.user32
            user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            for first in (True, False):
                with launched(exe, root, importing=first, extra_args=flags) as pages:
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
                    def expect(label, name):
                        def measured():
                            frame = print_window(hwnd)
                            if len(frame.resize((40,30)).getcolors(1200)) < 4:
                                frame = visible_window(hwnd)
                            if frame is None: return False
                            tile = frame.crop((0, 24, min(290,frame.width), min(160,frame.height)))
                            count = sum(1 for p in tile.getdata() if max(abs(x-y) for x,y in zip(p,colors[name]))<=10)
                            if count < 40: return False
                            tile.save(scratch / f"icon-{label}.png")
                            return count
                        print(label, name, wait_for(measured, 25), "native pixels", flush=True)
                    if first:
                        expect("import", "captured")
                        time.sleep(2)
                        state["step"] = "badge"
                        expect("live-badge", "badge")
                        state["step"] = "away"
                        wait_for(lambda: any("/signed-out" in x for x in pages()))
                        expect("redirect", "captured")
                    else:
                        expect("migrated-restart", "captured")
                if first:
                    prefs = root/"Default/Preferences"
                    previous = json.loads(prefs.read_bytes())
                    assert previous["browsr"]["favorites"]["home_icons"].pop("favorite")["home"] == url
                    del previous["browsr"]["favorites"]["home_icons"]
                    prefs.write_text(json.dumps(previous))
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
