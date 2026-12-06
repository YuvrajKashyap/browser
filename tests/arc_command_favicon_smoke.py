# SPDX-License-Identifier: GPL-3.0-only
"""Check local favicon pixels on history and bookmark command-bar results."""
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.request import Request, urlopen

from PIL import Image
from tests.arc_empty_space_visual import command
from tests.arc_visual_smoke import print_window, windows
from tests.command_bar_performance import controls
from tests.timed_archive_smoke import launched, wait_for

executable, scratch = map(Path, sys.argv[1:3])
output = scratch / "command-favicon-evidence"
output.mkdir(parents=True, exist_ok=True)
image = io.BytesIO()
Image.new("RGB", (32, 32), (244, 24, 15)).save(image, format="PNG")
icon = image.getvalue()
requests = []

class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        requests.append(self.path)
        name = "Historysentinel" if self.path.startswith("/history") else "Booksentinel"
        body = icon if self.path.endswith(".png") else (
            f'<title>{name}</title><link rel="icon" href="/{name}.png">'.encode())
        self.send_response(200)
        self.send_header("Content-Type", "image/png" if self.path.endswith(".png") else "text/html")
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_):
        pass

def keys(text):
    user = ctypes.windll.user32
    for char in text:
        user.keybd_event(ord(char.upper()), 0, 0, 0)
        user.keybd_event(ord(char.upper()), 0, 2, 0)

def chord(key):
    user = ctypes.windll.user32
    user.keybd_event(17, 0, 0, 0)
    user.keybd_event(ord(key), 0, 0, 0)
    user.keybd_event(ord(key), 0, 2, 0)
    user.keybd_event(17, 0, 2, 0)

with tempfile.TemporaryDirectory(dir=scratch) as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Site) as site:
    threading.Thread(target=site.serve_forever, daemon=True).start()
    root = Path(tmp)
    origin = f"http://127.0.0.1:{site.server_port}"
    default = root / "Default"
    default.mkdir()
    def folder(node_id, name, children):
        return {"children": children, "date_added": "13300000000000000",
                "date_modified": "13300000000000000", "guid": str(uuid.uuid4()),
                "id": node_id, "name": name, "type": "folder"}
    bookmark = {"date_added": "13300000000000000", "guid": str(uuid.uuid4()),
                "id": "4", "name": "Booksentinel", "type": "url",
                "url": origin + "/bookmark"}
    data = {"version": 1, "checksum": "", "roots": {
        "bookmark_bar": folder("1", "Bookmarks bar", [bookmark]),
        "other": folder("2", "Other bookmarks", []),
        "synced": folder("3", "Mobile bookmarks", [])}}
    (default / "Bookmarks").write_text(json.dumps(data), encoding="utf-8")
    with launched(executable, root, extra_args=["--force-device-scale-factor=1"]) as pages:
        print("Waiting for fixture startup", flush=True)
        wait_for(pages, seconds=90)
        port = int((root / "DevToolsActivePort").read_text().splitlines()[0])
        def targets():
            with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as response:
                return json.load(response)
        target = wait_for(lambda: next((x for x in targets() if x["type"] == "page"), None), 90)
        hwnd = wait_for(lambda: next((h for h, _ in windows(pages.browser_pid)), None), 90)
        helper = Path(__file__).with_name("focus_fixture_window.ps1")
        env = dict(__import__("os").environ, BROWSR_FOCUS_HELPER=str(helper), BROWSR_HWND=str(hwnd), BROWSR_FIXTURE_PID=str(pages.browser_pid))
        focus = ". $env:BROWSR_FOCUS_HELPER; if ([BrowsrFixtureFocus]::Select([IntPtr][long]$env:BROWSR_HWND,[uint32]$env:BROWSR_FIXTURE_PID)) {exit 0}; exit 1"
        subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", focus], env=env, check=True, timeout=30)
        print("Navigating synthetic pages", flush=True)
        for path in ("history", "bookmark"):
            command(target, "Page.navigate", {"url": origin + "/" + path})
            expected = "Historysentinel" if path == "history" else "Booksentinel"
            wait_for(lambda: "/" + expected + ".png" in requests, 60)
        command(target, "Page.navigate", {"url": "about:blank"})
        time.sleep(2)
        for query in ("historysentinel", "booksentinel"):
            print("Searching", query, flush=True)
            chord("L")
            time.sleep(.5)
            keys(query)
            def result():
                rows = controls(hwnd)
                kind = "history" if query == "historysentinel" else "bookmark"
                return any(query in row["name"].lower() and kind in row["name"].lower()
                           for row in rows)
            wait_for(result, 40)
            time.sleep(2)
            frame = print_window(hwnd)
            frame.save(output / (query + ".png"))
            # The blank page has no red content; red pixels within the centered
            # command panel correspond to the synthetic favicon.
            region = frame.crop((frame.width // 4, frame.height // 5,
                                 frame.width * 3 // 4, frame.height * 4 // 5))
            red = sum(1 for r,g,b in region.getdata() if r > 200 and g < 70 and b < 70)
            if red < 20:
                raise AssertionError(f"{query}: no red favicon in command panel ({red} pixels)")
            print(f"PASS {query} suggestion favicon ({red} red pixels)", flush=True)
            ctypes.windll.user32.keybd_event(27, 0, 0, 0)
            ctypes.windll.user32.keybd_event(27, 0, 2, 0)
            time.sleep(.5)
    site.shutdown()
